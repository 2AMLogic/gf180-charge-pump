"""Run, check and reproduce layout/taps/report.json: the guard-ring and tap-distance checks of the #115 body rails.

The record (layout/record.json ``body_rails``) says what the generator drew: one
guard ring per MOS device cell, labelled with the cell's body net, and the
tap-distance bound with its PDK source. This runner asks the pinned ``klt``
whether that drawing holds, on the committed stream and nothing else:

- ``klt ring-check``, twice per MOS device cell (``--cells <cell>``): the ring's
  diffusion (Comp 22/0) and its Metal1 rail (34/0) must each be one closed
  annulus. The units' own shapes inside the ring are enclosed polygons and are
  ignored (``--ignore-enclosed``); a break in the perimeter still fails.
- ``klt tap-distance``, once per PDK rule (DF.13/DF.14 for 3.3 V and for 5/6 V
  diffusion): every source/drain diffusion lies within the bound of a tap of the
  right kind -- a P+ substrate tie for NMOS diffusion, an N+ well tie for PMOS
  diffusion, each well an island -- counting only taps wired to a design rail
  (``--tap-net`` with a Metal1 connectivity spec). klt measures every point of
  the subject, which is stricter than the DRM's whole-polygon selection.

    python3 layout/taps/run_taps.py            rewrite report.json
    python3 layout/taps/run_taps.py --check    exit 0 only when a fresh run reproduces the committed report
                                              and it is bound to the committed stream

Run under the pinned toolchain (signoff/requirements.txt and the PDK revision
from signoff/README.md); anything else is refused with exit 3 before a check
runs, by the shared guard layout/toolchain_pin.py.

Exit codes: 0 written or verified, and every check passed; 1 a check failed
(the verdict is in the report) or klt produced no verdict; 2 the committed
report is missing; 3 drift (the committed report differs from a fresh run).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(ROOT / "sim"))
import generate_layout  # noqa: E402
import toolchain_pin  # noqa: E402
from harness.strict_json import no_duplicate_keys  # noqa: E402

REPORT = HERE / "report.json"
STREAM = generate_layout.STREAM
RECORD = generate_layout.RECORD
TOP_CELL = generate_layout.TOP_CELL

#: The ring, per layer it must be continuous on: its diffusion and its Metal1 rail.
RING_LAYERS = (("diffusion", (22, 0)), ("metal", (34, 0)))
#: One row per PDK rule: (rule, voltage, subject, taps, island). ``subject`` and ``taps`` are klt layer
#: expressions (left to right: ``+`` union, ``&`` intersection, ``-`` difference). The subject is the
#: source/drain diffusion at that voltage -- ``dualgate`` (55/0) marks 5/6 V diffusion and ``v5_xtor``
#: (112/1) 5 V, so the 3.3 V subject touches neither -- outside every Nwell for NMOS (DF.14), inside
#: for PMOS (DF.13, each Nwell an island). The taps are the diffusion of the opposite doping on the same
#: side of the well: P+ outside Nwell is a substrate tie, N+ inside Nwell a well tie.
TAP_RULES = (
    ("DF.14_LV", "3.3V", "22/0 & 32/0 - 21/0 - 55/0 - 112/1", "22/0 & 31/0 - 21/0", None),
    ("DF.14_MV", "5/6V", "22/0 & 32/0 - 21/0 & 55/0", "22/0 & 31/0 - 21/0", None),
    ("DF.13_LV", "3.3V", "22/0 & 31/0 & 21/0 - 55/0 - 112/1", "22/0 & 32/0 & 21/0", "21/0"),
    ("DF.13_MV", "5/6V", "22/0 & 31/0 & 21/0 & 55/0", "22/0 & 32/0 & 21/0", "21/0"),
)
#: klt's connectivity spec for ``--tap-net``: a tap counts when its Metal1 reaches a label on Metal1/LABEL.
NET_SPEC = {"stackup": [{"name": "metal1", "layer": "34/0", "label_layer": "34/10"}], "vias": [], "tap_connect_to": "metal1"}

EXIT_OK, EXIT_FAILED, EXIT_MISSING, EXIT_DRIFT = 0, 1, 2, 3


class CheckError(RuntimeError):
    """klt produced no verdict."""


def tap_nets(body: dict) -> dict[str, tuple[str, ...]]:
    """Which rails a rule's taps may carry, read from the record: a substrate tie is wired to an NMOS rail
    or to a PNP collector's net, a well tie to a PMOS rail or to a PNP base's net."""
    substrate = {row["label"] for row in body["cells"] if row["ring"] == "p-substrate"}
    well = {row["label"] for row in body["cells"] if row["ring"] == "n-well"}
    for row in body["pnp_ties"]:
        substrate.add(row["collector_label"])
        well.add(row["base_label"])
    return {"substrate": tuple(sorted(substrate)), "well": tuple(sorted(well))}


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_report(path: Path) -> dict:
    return json.loads(path.read_text(), object_pairs_hook=no_duplicate_keys)


def run_klt(argv: list[str], cwd: Path) -> dict:
    """Run one ``klt`` check from ``cwd`` and return its JSON report; exit 3 is a failed check, not an error."""
    command = [*toolchain_pin.KLT, *argv, "--format", "json"]
    try:
        proc = subprocess.run(command, text=True, capture_output=True, check=False, cwd=cwd)
    except OSError as exc:
        raise CheckError(f"`{' '.join(command)}` could not run: {exc}") from exc
    if proc.returncode not in (0, 3):
        raise CheckError(f"`{' '.join(command)}` exited {proc.returncode}:\n{proc.stdout}\n{proc.stderr}")
    try:
        return json.loads(proc.stdout)
    except ValueError as exc:
        raise CheckError(f"`{' '.join(command)}` printed no JSON report: {exc}\n{proc.stdout}") from exc


def violations(report: dict) -> list[dict]:
    """The violations klt reported, each reduced to what identifies it (no polygon point lists)."""
    return [{key: row.get(key) for key in ("rule", "kind", "layer", "cell", "bbox", "description") if row.get(key) is not None}
            for row in report.get("violations") or []]


def ring_checks(rails: list[dict], stream: str, cwd: Path) -> list[dict]:
    """``klt ring-check`` on every MOS device cell's ring, on its diffusion and on its Metal1."""
    results = []
    for row in rails:
        for name, (layer, datatype) in RING_LAYERS:
            report = run_klt(["ring-check", stream, "--layers", json.dumps([[layer, datatype]]), "--cells", row["cell"],
                              "--top", TOP_CELL, "--ignore-enclosed"], cwd)
            results.append({
                "cell": row["cell"], "label": row["label"], "ring": row["ring"], "on": name, "layer": [layer, datatype],
                "status": report["status"], "violation_count": report["violation_count"], "violations": violations(report),
            })
    return results


def tap_distances(stream: str, cwd: Path, scratch: Path, bound: dict, nets_by_side: dict) -> list[dict]:
    """``klt tap-distance`` once per PDK rule, counting only taps wired to a design rail."""
    spec = scratch / "net_spec.json"
    spec.write_text(json.dumps(NET_SPEC) + "\n")
    results = []
    for rule, voltage, subject, taps, island in TAP_RULES:
        nets = nets_by_side["substrate" if island is None else "well"]
        argv = ["tap-distance", stream, "--top", TOP_CELL, "--subject", subject, "--taps", taps,
                "--max-distance-um", str(bound[voltage]), "--net-spec", str(spec)]
        for net in nets:
            argv += ["--tap-net", net]
        if island:
            argv += ["--island", island]
        report = run_klt(argv, cwd)
        if report.get("input_hash") != "sha256:" + file_sha256(cwd / stream):
            raise CheckError(f"`klt tap-distance` read {report.get('input_hash')}, not the committed stream")
        results.append({
            "rule": rule, "voltage": voltage, "subject": subject, "taps": taps, "island": island, "tap_nets": list(nets),
            "max_distance_um": bound[voltage], "status": report["status"], "violation_count": report["violation_count"],
            "island_count": len(report.get("islands") or []), "measured_max_distance_um": report["measurement"]["measured_max_distance_um"],
            "lower_bound_um": report["measurement"]["lower_bound_um"], "error_bound_um": report["measurement"]["error_bound_um"],
            "violations": violations(report),
        })
    return results


def run_checks(pins: dict) -> dict:
    """Every check on the committed stream, under the pinned toolchain ``pins`` names; the report is built
    from their verdicts and from the record's own statement of what was drawn."""
    import klayout  # noqa: PLC0415

    body = json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys)["body_rails"]
    rails = sorted(body["cells"], key=lambda row: row["cell"])
    stream = STREAM.relative_to(ROOT).as_posix()
    with tempfile.TemporaryDirectory() as temp:
        rings = ring_checks(rails, stream, ROOT)
        distances = tap_distances(stream, ROOT, Path(temp), body["tap_distance"]["bound_um"], tap_nets(body))
    return {
        "schema_version": 1,
        "kind": "gf180-charge-pump-taps-report",
        "issue": 115,
        "stream": {"path": stream, "sha256": file_sha256(STREAM)},
        "toolchain": {"klt": {"version": pins["klt_version"], "git_commit": pins["klt_last_verified_commit"]},
                      "klayout": klayout.__version__},
        "rings": {"check": "klt ring-check --ignore-enclosed, per MOS device cell (--cells), on the ring's diffusion and on its Metal1",
                  "cells": len(rails), "continuous": sum(1 for row in rings if row["status"] == "continuous"),
                  "results": rings},
        "tap_distance": {"check": "klt tap-distance --tap-net, per PDK rule, counting only taps wired to a design rail",
                         "bound_um": body["tap_distance"]["bound_um"], "source": body["tap_distance"]["source"],
                         "results": distances},
    }


def verdict(report: dict) -> str:
    rings_ok = all(row["status"] == "continuous" for row in report["rings"]["results"])
    taps_ok = all(row["status"] == "pass" for row in report["tap_distance"]["results"])
    return "pass" if rings_ok and taps_ok else "fail"


def render_report(report: dict) -> bytes:
    return (json.dumps({**report, "status": verdict(report)}, indent=2) + "\n").encode()


def summarize(report: dict) -> str:
    rings = report["rings"]
    distances = report["tap_distance"]["results"]
    worst = max(row["measured_max_distance_um"] for row in distances)
    return (f"status: {verdict(report)}; rings continuous {rings['continuous']} of {len(rings['results'])} "
            f"({rings['cells']} cells, diffusion and Metal1); tap-distance {sum(1 for r in distances if r['status'] == 'pass')} of "
            f"{len(distances)} rules pass, worst {worst:.3f} um of {min(r['max_distance_um'] for r in distances):g}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="re-run every check and exit 3 unless the committed report reproduces byte for byte")
    args = parser.parse_args(argv)
    try:
        pins, _ = toolchain_pin.require_pinned()
        fresh = render_report(run_checks(pins))
    except (toolchain_pin.PinsError, toolchain_pin.ToolchainDrift) as exc:
        print(exc, file=sys.stderr)
        return EXIT_DRIFT
    except (CheckError, KeyError, ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return EXIT_FAILED
    if args.check:
        if not REPORT.is_file():
            print(f"{REPORT}: missing (run python3 layout/taps/run_taps.py)", file=sys.stderr)
            return EXIT_MISSING
        committed = REPORT.read_bytes()
        if committed != fresh:
            print(f"{REPORT}: differs from a fresh run of layout/taps/run_taps.py; regenerate it", file=sys.stderr)
            return EXIT_DRIFT
        report = json.loads(committed, object_pairs_hook=no_duplicate_keys)
    else:
        REPORT.write_bytes(fresh)
        report = json.loads(fresh, object_pairs_hook=no_duplicate_keys)
        print(f"wrote {REPORT}")
    print(summarize(report))
    return EXIT_OK if report["status"] == "pass" else EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
