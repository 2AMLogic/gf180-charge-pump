"""Voltage probes and inclusive limit checks for the topology and HV comparisons."""

import math
import re
from decimal import Decimal


def voltage_precision(waveform, closed):
    if waveform and closed:
        return ["set numdgt=17", "set measureprec=17"]
    return ["set numdgt=10", "set measureprec=14"] if waveform else ["set numdgt=10"]


def closed_window(name, node, start, stop):
    """Clip the saved piecewise-linear waveform to both inclusive time bounds."""
    first, last = f"{name}_first", f"{name}_last"
    signal = f"v({node})"
    # Bracket the requested interval. A plain [[start,stop]] slice discards
    # the segments crossing its ends, including windows between two samples.
    lines = [f"let {first} = length(time[[0,{start}]]) - 1",
             f"let {last} = length(time) - length(time[[{stop},vecmax(time)]])",
             f"let {name} = {signal}[{first},{last}]"]
    for index, neighbor, slot, t in ((first, f"{first}+1", "0", start),
                                     (last, f"{last}-1", f"{last}-{first}", stop)):
        # Use the original vector for both interpolations, even when both
        # endpoints fall in the same segment. Keep exact samples verbatim.
        delta_t = f"(time[{neighbor}] - time[{index}])"
        delta_v = f"({signal}[{neighbor}] - {signal}[{index}])"
        lines.append(f"let {name}[{slot}] = time[{index}] eq {t} ? {signal}[{index}] : "
                     f"{signal}[{index}] + {delta_v} * (({t} - time[{index}]) / {delta_t})")
    return lines


def voltage_extremum(commands, required, name, op, node, start, stop, *, waveform, closed=True):
    """Use the saved transient in new decks. Reproduce archived meas commands byte for byte."""
    if waveform and closed:
        window = f"{name}_window"
        commands.extend(closed_window(window, node, start, stop))
        commands.extend([f"let {name} = vec{op.lower()}({window})", f"print {name}"])
    elif waveform:
        commands.extend([f"let {name} = vec{op.lower()}(v({node})[[{start},{stop}]])", f"print {name}"])
    else:
        commands.append(f"meas tran {name} {op} v({node}) from={start} to={stop}")
    required.append(name)


def precise_find_output(log, name):
    """Older ngspice versions ignore measureprec. Check the actual FIND output."""
    return re.search(rf"(?m)^{name}\s*=\s*[-+]?\d\.\d{{16,}}[eE][-+]?\d+", log) is not None


def half_ulp(value):
    """Worst-case rounding of an archived six-significant-digit measurement."""
    return Decimal(1).scaleb(value.adjusted() - 5) / 2 if value else Decimal(0)


def above_floor(value, floor, error):
    """Inclusive grade for a decimal reading with a symmetric error interval."""
    if value - error >= floor:
        return True
    if value + error < floor:
        return False
    return None


def at_least(value, floor, *, rounded=True):
    v = Decimal(str(value))
    return above_floor(v, Decimal(str(floor)), half_ulp(v) if rounded else 0)


def at_most(value, ceiling, *, rounded=True):
    return at_least(-value, -ceiling, rounded=rounded)


SOLVER_RELTOL = Decimal("1e-3")
SOLVER_VNTOL_V = Decimal("1e-6")


def below_ceiling_with_tolerance(value, ceiling, *, rounded=True):
    """Grade a single-run peak against a ceiling the solver cannot resolve exactly.

    The default voltage tolerance term at the ceiling (``vntol + reltol * ceiling``) plus the
    printed resolution bounds what one run can distinguish. A peak within that distance of the
    ceiling on either side, exact contact included, stays ``None`` until independent timestep
    and tolerance refinements shrink it. ``True`` and ``False`` need a margin beyond it.
    """
    v, limit = Decimal(str(value)), Decimal(str(ceiling))
    resolution = SOLVER_VNTOL_V + SOLVER_RELTOL * abs(limit) + (half_ulp(v) if rounded else 0)
    if limit - v > resolution:
        return True
    if v - limit > resolution:
        return False
    return None


def both_grades(first, second):
    """A decisive violation takes precedence over an uncertain reading."""
    if first is False or second is False:
        return False
    return first and second


def in_band(low, high, floor, ceiling, *, rounded=True):
    return both_grades(at_least(low, floor, rounded=rounded), at_most(high, ceiling, rounded=rounded))


def initial_pgood(log):
    """Read the rounded node voltage from ngspice's initial transient solution."""
    table = re.search(r"(?m)^Initial Transient Solution\r?\n-+\s+Node[ \t]+Voltage\r?\n"
                      r"-+[ \t]+-+\r?\n((?:[^\r\n]+\r?\n)+)", log)
    if table is None:
        return None
    values = re.findall(r"(?m)^pgood[ \t]+(\S+)[ \t]*\r?$", table[1])
    if len(values) != 1:
        return None
    try:
        voltage = float(values[0])
    except ValueError:
        return None
    return voltage if math.isfinite(voltage) else None


def pgood_low_until(measurements, floor, logic_v, *, rounded, rounded_trip):
    # The operating-point table uses six significant digits even in a deck
    # whose waveform probes print at round-trip precision.
    initial = measurements.get("pgood_initial")
    starts_high = at_least(initial, logic_v) if initial is not None else None
    starts_low = None if starts_high is None else not starts_high
    first_assertion = measurements["vout_at_pgood"]
    if first_assertion is not None:
        assertion_ok = at_least(first_assertion, floor, rounded=rounded_trip)
    else:
        # A low maximum proves there was no assertion. If the node did reach
        # logic high, the missing crossing cannot establish VOUT at that time.
        reached_high = at_least(measurements["pgood_high"], logic_v, rounded=rounded)
        assertion_ok = True if reached_high is False else None
    return both_grades(starts_low, assertion_ok)
