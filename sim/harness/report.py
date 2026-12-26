"""Grid summaries and spec checks.

GENERIC CORE: grid summaries, per-axis sensitivity (the guard against a corner
sweep that silently pins one axis to typical), spec-check evaluation, result
reconciliation and PVT-matrix conformance. None of this reads a block-specific
field by name -- it works over ``tb.measure`` / ``tb.checks`` (both generic,
see testbench.py). :func:`analyze_results` also applies this block's scope rule
(pump_evidence.py).

This module writes no records: each experiment on a pump writes its own.
"""

from __future__ import annotations

import math
from collections import defaultdict

from .corners import (
    DEFAULT_MIMCAP_SECTIONS,
    FAMILIES,
    DEFAULT_SUPPLY_TOLERANCE,
    DEFAULT_TEMPERATURES_C,
)
from . import pump_evidence
from .runner import PointResult
from .testbench import AXES, Testbench

#: Minimum number of distinct process corners for the matrix to count as
#: "full" without a written justification.
MIN_PROCESS_CORNERS = 3

#: Maximum number of absent tuples listed in coverage metadata; the exact
#: total is always reported separately.
COVERAGE_SAMPLE_LIMIT = 5

#: Index of the MOS section inside ``point["corner_sections"]``.
_MOS_IDX = FAMILIES.index("mos")

# The process axis holds the MIM-cap section fixed and the mimcap axis holds
# the MOS section fixed, so a flat MIM axis cannot hide inside "process".
_AXIS_GROUP_KEY = {
    "process": lambda p: (p["temp_c"], p["vdd"], p["mimcap"]),
    "temperature": lambda p: (p["corner"], p["vdd"]),
    "supply": lambda p: (p["corner"], p["temp_c"]),
    "mimcap": lambda p: (p["corner_sections"][_MOS_IDX], p["temp_c"], p["vdd"]),
}
#: Names of the fixed axes (in key order) for each swept axis's slices.
_AXIS_FIXED = {
    "process": ("temp_c", "vdd", "mimcap"),
    "temperature": ("corner", "vdd"),
    "supply": ("corner", "temp_c"),
    "mimcap": ("mos", "temp_c", "vdd"),
}
_AXIS_LEVEL = {
    "process": lambda p: p["corner"],
    "temperature": lambda p: p["temp_c"],
    "supply": lambda p: p["vdd"],
    "mimcap": lambda p: p["mimcap"],
}


def summarize(results: list[PointResult], measure_names: list[str]) -> dict:
    """Min / max / mean / spread of each measurement across the PVT grid."""
    summary: dict[str, dict] = {}
    ok = [r for r in results if r.status == "ok"]
    for name in measure_names:
        samples = [
            (r.measurements[name], r.point.corner_id, r.point.mimcap)
            for r in ok if name in r.measurements
        ]
        if not samples:
            summary[name] = {"n": 0}
            continue
        values = [v for v, _, _ in samples]
        lo_value, lo_at, lo_mimcap = min(samples, key=lambda s: s[0])
        hi_value, hi_at, hi_mimcap = max(samples, key=lambda s: s[0])
        mean = sum(values) / len(values)
        spread_pct = (hi_value - lo_value) / abs(mean) * 100.0 if mean else None
        summary[name] = {
            "n": len(values),
            "min": lo_value,
            "min_at": lo_at,
            "min_mimcap": lo_mimcap,
            "max": hi_value,
            "max_at": hi_at,
            "max_mimcap": hi_mimcap,
            "mean": mean,
            "spread_pct": spread_pct,
        }
    return summary


def _spread_pct(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    if not mean:
        return None
    return (max(values) - min(values)) / abs(mean) * 100.0


def axis_sensitivity(results: list[PointResult], measure_names: list[str]) -> dict:
    """Per-axis spread: does *each* PVT axis move each measurement?

    For axis ``a``, the grid is sliced into groups in which the other two
    axes are held fixed, so the only thing varying inside a group is ``a``.
    ``min_pct`` is the weakest slice (what a ``min_spread_pct_by_axis`` floor
    is checked against, so a single stuck slice cannot hide behind the
    others); ``max_pct`` is the strongest. Swept slices whose relative spread
    is undefined (zero mean) are listed in ``undefined_slices`` and make any
    configured per-axis check fail -- they are never dropped or read as 0.
    Fewer than two distinct levels
    means the axis was never swept -- reported as unverifiable, not a pass.
    """
    ok = [r for r in results if r.status == "ok"]
    points = [(r.point.as_dict(), r.measurements) for r in ok]

    out: dict[str, dict] = {}
    for name in measure_names:
        per_axis: dict[str, dict] = {}
        rows = [(p, m[name]) for p, m in points if name in m]
        for axis in AXES:
            levels = {_AXIS_LEVEL[axis](p) for p, _ in rows}
            groups: dict[tuple, list[float]] = defaultdict(list)
            for point, value in rows:
                groups[_AXIS_GROUP_KEY[axis](point)].append(value)
            spreads: list[float] = []
            undefined: list[dict] = []
            for key, values in groups.items():
                spread = _spread_pct(values)
                if spread is not None:
                    spreads.append(spread)
                elif len(values) >= 2:
                    # Swept slice whose relative spread is undefined (zero
                    # mean). Never drop it or call it 0: keep it so the
                    # per-axis checks can fail on it by name.
                    undefined.append(
                        {
                            "fixed": dict(zip(_AXIS_FIXED[axis], key)),
                            "reason": "zero mean -- relative spread undefined",
                            "values": list(values),
                        }
                    )
            per_axis[axis] = {
                "levels": len(levels),
                "groups": len(groups),
                "min_pct": min(spreads) if spreads else None,
                "max_pct": max(spreads) if spreads else None,
                "undefined_slices": undefined,
            }
        out[name] = per_axis
    return out


def evaluate_checks(
    checks: dict[str, dict],
    results: list[PointResult],
    summary: dict,
    sensitivity: dict | None = None,
    allow_unswept_axes: bool = False,
) -> list[dict]:
    """Return a list of check failures (empty list == everything passed).

    ``allow_unswept_axes`` downgrades "this axis was never swept, so its
    sensitivity is unverifiable" from a failure to a silent skip -- only set
    for runs already declared non-evidence or that carry a written subset
    justification.
    """
    sensitivity = sensitivity or {}
    failures: list[dict] = []

    def _bad(x) -> bool:
        # NaN makes every comparison False, i.e. a silent pass -- refuse it.
        return x is not None and (
            isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x)
        )

    def _nonfinite(name, kind, limit, value, at, **extra):
        failures.append(
            {"measurement": name, "kind": kind, **extra, "limit": limit, "value": value,
             "at": at, "note": "nonfinite limit or value -- cannot compare"}
        )

    for name, spec in checks.items():
        low = spec.get("min")
        high = spec.get("max")
        if low is not None or high is not None:
            for result in results:
                if result.status != "ok" or name not in result.measurements:
                    continue
                value = result.measurements[name]
                if _bad(value) or _bad(low) or _bad(high):
                    _nonfinite(name, "min/max", {"min": low, "max": high}, value,
                               result.point.corner_id, mimcap=result.point.mimcap)
                    continue
                if low is not None and value < low:
                    failures.append(
                        {"measurement": name, "kind": "min", "limit": low, "value": value,
                         "at": result.point.corner_id, "mimcap": result.point.mimcap}
                    )
                if high is not None and value > high:
                    failures.append(
                        {"measurement": name, "kind": "max", "limit": high, "value": value,
                         "at": result.point.corner_id, "mimcap": result.point.mimcap}
                    )
        for kind, limit in (
            ("max_spread_pct", spec.get("max_spread_pct")),
            ("min_spread_pct", spec.get("min_spread_pct")),
        ):
            if limit is None:
                continue
            observed = (summary.get(name) or {}).get("spread_pct")
            if _bad(limit) or _bad(observed):
                _nonfinite(name, kind, limit, observed, "grid")
                continue
            violated = (
                observed is None
                or (kind == "max_spread_pct" and observed > limit)
                or (kind == "min_spread_pct" and observed < limit)
            )
            if violated:
                failures.append(
                    {"measurement": name, "kind": kind, "limit": limit, "value": observed, "at": "grid"}
                )
        for kind, key, reduce_key in (
            ("min_spread_pct_by_axis", "min_spread_pct_by_axis", "min_pct"),
            ("max_spread_pct_by_axis", "max_spread_pct_by_axis", "max_pct"),
        ):
            for axis, limit in (spec.get(key) or {}).items():
                stats = (sensitivity.get(name) or {}).get(axis) or {}
                if stats.get("levels", 0) < 2:
                    if allow_unswept_axes:
                        continue
                    failures.append(
                        {"measurement": name, "kind": kind, "axis": axis, "limit": limit,
                         "value": None, "at": f"axis:{axis}",
                         "note": "axis was never swept — sensitivity unverifiable"}
                    )
                    continue
                undefined = stats.get("undefined_slices") or []
                if undefined and not _bad(limit):
                    for sl in undefined:
                        failures.append(
                            {"measurement": name, "kind": kind, "axis": axis, "limit": limit,
                             "value": None, "at": f"axis:{axis}", "fixed": sl["fixed"],
                             "note": f"swept slice at fixed {sl['fixed']} has undefined "
                                     f"relative spread ({sl['reason']}) -- cannot verify"}
                        )
                    continue
                observed = stats.get(reduce_key)
                if _bad(limit) or _bad(observed):
                    _nonfinite(name, kind, limit, observed, f"axis:{axis}", axis=axis)
                    continue
                violated = (
                    observed is None
                    or (kind == "min_spread_pct_by_axis" and observed < limit)
                    or (kind == "max_spread_pct_by_axis" and observed > limit)
                )
                if violated:
                    failures.append(
                        {"measurement": name, "kind": kind, "axis": axis, "limit": limit,
                         "value": observed, "at": f"axis:{axis}"}
                    )
    return failures


def _tuple_coverage(tuples: set, expected: set) -> dict:
    """Coverage of ``expected`` (process, temp, vdd) tuples by ``tuples``.

    Counts are over unique normalized tuples, so repeats never fill holes.
    ``absent_samples`` is the first COVERAGE_SAMPLE_LIMIT absent tuples in
    sorted order; ``absent`` is the exact total.
    """
    absent = sorted(expected - tuples)
    return {
        "complete": not absent,
        "expected": len(expected),
        "observed": len(tuples & expected),
        "absent": len(absent),
        "absent_samples": [
            {"corner": c, "temp_c": t, "vdd": v}
            for c, t, v in absent[:COVERAGE_SAMPLE_LIMIT]
        ],
    }


def _fmt_tuple(sample: dict) -> str:
    return f"{sample['corner']}/{sample['temp_c']:g} C/{sample['vdd']:.2f} V"


def _point_key(point) -> tuple:
    """Actual PVT identity (process, temperature, supply), never the
    rounded ``corner_id`` artifact name."""
    return (point.corner.name, round(point.temp_c, 6), round(point.vdd, 6))


def _key_samples(keys) -> list[dict]:
    return [
        {"corner": c, "temp_c": t, "vdd": v}
        for c, t, v in sorted(keys)[:COVERAGE_SAMPLE_LIMIT]
    ]


def reconcile_results(points, results) -> dict:
    """Compare the requested PVT points with the supplied results.

    Exactly one result per requested point is required. Reports missing
    requested points, duplicated result identities, and results for points
    that were never requested (each as an exact count plus the first
    COVERAGE_SAMPLE_LIMIT sorted samples). An empty requested grid is a
    problem of its own: there is nothing for a verdict to be about.
    ``complete`` is False whenever ``problems`` is nonempty.
    """
    requested = {_point_key(p) for p in points}
    counts: dict[tuple, int] = {}
    for r in results:
        key = _point_key(r.point)
        counts[key] = counts.get(key, 0) + 1
    missing = requested - set(counts)
    duplicate = {k for k, n in counts.items() if n > 1 and k in requested}
    unexpected = set(counts) - requested
    problems: list[str] = []
    if not requested:
        problems.append("empty requested grid: no PVT points were requested")
    if missing:
        problems.append(f"{len(missing)} requested point(s) have no result")
    if duplicate:
        problems.append(f"{len(duplicate)} requested point(s) have more than one result")
    if unexpected:
        problems.append(f"{len(unexpected)} result identity(ies) were never requested")
    return {
        "complete": not problems,
        "requested": len(requested),
        "results": len(results),
        "missing": len(missing),
        "missing_samples": _key_samples(missing),
        "duplicate": len(duplicate),
        "duplicate_samples": _key_samples(duplicate),
        "unexpected": len(unexpected),
        "unexpected_samples": _key_samples(unexpected),
        "problems": problems,
    }


def matrix_conformance(tb: Testbench, points) -> dict:
    """Is this run the full PVT matrix, or a subset?

    A block's evidence convention should require the "corner matrix run"
    field to state the full matrix unless the record states why a subset was
    used; this returns what is missing so the caller can insist on a written
    justification instead of quietly recording a thinner run.
    """
    temps = {round(p.temp_c, 6) for p in points}
    supplies = {round(p.vdd, 6) for p in points}
    process = {p.corner.name for p in points}
    mos_sections = {p.corner.section("mos") for p in points}
    mimcap_sections = {p.mimcap for p in points}

    required_temps = {round(t, 6) for t in DEFAULT_TEMPERATURES_C}
    required_mimcaps = set(DEFAULT_MIMCAP_SECTIONS)
    nominal = tb.nominal_supply_v
    required_supplies = {
        round(nominal * (1.0 - DEFAULT_SUPPLY_TOLERANCE), 6),
        round(nominal, 6),
        round(nominal * (1.0 + DEFAULT_SUPPLY_TOLERANCE), 6),
    }

    missing: list[str] = []
    if not required_temps <= temps:
        missing.append(
            "temperature: missing " + ", ".join(f"{t:g} C" for t in sorted(required_temps - temps))
        )
    if not required_supplies <= supplies:
        missing.append(
            "supply: missing " + ", ".join(f"{v:.2f} V" for v in sorted(required_supplies - supplies))
        )
    if len(mos_sections) < MIN_PROCESS_CORNERS:
        missing.append(
            f"process: only {len(mos_sections)} MOS corner(s) ({', '.join(sorted(mos_sections))}); "
            f"at least {MIN_PROCESS_CORNERS} expected"
        )
    if not required_mimcaps <= mimcap_sections:
        missing.append(
            "mimcap: missing " + ", ".join(sorted(required_mimcaps - mimcap_sections))
        )
    else:
        observed_pairs = {(p.corner.section("mos"), p.mimcap) for p in points}
        expected_pairs = {(m, c) for m in mos_sections for c in (required_mimcaps | mimcap_sections)}
        missing_pairs = sorted(expected_pairs - observed_pairs)
        if missing_pairs:
            shown_pairs = ", ".join(f"{m}/{c}" for m, c in missing_pairs[:COVERAGE_SAMPLE_LIMIT])
            more_pairs = len(missing_pairs) - len(missing_pairs[:COVERAGE_SAMPLE_LIMIT])
            missing.append(
                f"mimcap: {len(missing_pairs)} of {len(expected_pairs)} "
                f"MOS/MIM-cap combinations absent (e.g. {shown_pairs}"
                + (f", and {more_pairs} more" if more_pairs > 0 else "") + ")"
            )

    # Tuple coverage: every observed process must appear at every required
    # temperature/supply, and the observed axes must form a full Cartesian
    # product (holes involving extra temperatures/supplies count too).
    tuples = {(p.corner.name, round(p.temp_c, 6), round(p.vdd, 6)) for p in points}
    expected = {
        (c, t, v)
        for c in process
        for t in (required_temps | temps)
        for v in (required_supplies | supplies)
    }
    coverage = _tuple_coverage(tuples, expected)
    if coverage["absent"]:
        shown = ", ".join(_fmt_tuple(x) for x in coverage["absent_samples"])
        more = coverage["absent"] - len(coverage["absent_samples"])
        missing.append(
            f"tuples: {coverage['absent']} of {coverage['expected']} "
            f"process/temperature/supply combinations absent (e.g. {shown}"
            + (f", and {more} more" if more > 0 else "") + ")"
        )
    return {"full": not missing, "missing": missing, "coverage": coverage}


def analyze_results(
    tb: Testbench,
    points,
    results: list[PointResult],
    allow_unswept_axes: bool = False,
) -> dict:
    """Summary, per-axis sensitivity, limit-check failures, scope-rule output
    and grid reconciliation for one result set, plus the ok-point count.
    """
    measure_names = list(tb.measure)
    summary = summarize(results, measure_names)
    sensitivity = axis_sensitivity(results, measure_names)
    failures = evaluate_checks(
        tb.checks, results, summary, sensitivity, allow_unswept_axes=allow_unswept_axes
    )
    # Block scope rule: Vout lines state load and corner, and a negative stress
    # margin fails the run regardless of the bench's own .measure checks.
    scope = pump_evidence.evaluate(tb.checks, measure_names, results)
    seen = {(f["measurement"], f["at"]) for f in failures if f["kind"] == "max"}
    failures += [f for f in scope["failures"]
                 if not (f["kind"] == "stress_margin" and (f["measurement"], f["at"]) in seen)]
    # Reconcile before any verdict: limit checks skip absent points, so a
    # short/duplicated/foreign result list would otherwise pass vacuously.
    reconciliation = reconcile_results(points, results)
    return {
        "summary": summary,
        "sensitivity": sensitivity,
        "failures": failures,
        "scope": {"output_lines": scope["output_lines"], "stress": scope["stress"]},
        "reconciliation": reconciliation,
        "n_ok": sum(1 for r in results if r.status == "ok"),
    }
