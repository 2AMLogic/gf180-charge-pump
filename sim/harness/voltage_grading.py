"""Voltage probes and inclusive limit checks for the topology and HV comparisons."""

import re
from decimal import Decimal


def voltage_extremum(commands, required, name, op, node, start, stop, *, waveform):
    """Use the saved transient in new decks. Reproduce archived meas commands byte for byte."""
    if waveform:
        commands.extend([f"let {name} = vec{op.lower()}(v({node})[[{start},{stop}]])", f"print {name}"])
    else:
        commands.append(f"meas tran {name} {op} v({node}) from={start} to={stop}")
    required.append(name)


def precise_find_output(log, name):
    """Older ngspice versions ignore measureprec. Check the actual FIND output."""
    return re.search(rf"(?m)^{name}\s*=\s*[-+]?\d\.\d{{9,}}[eE][-+]?\d+", log) is not None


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


def both_grades(first, second):
    """A decisive violation takes precedence over an uncertain reading."""
    if first is False or second is False:
        return False
    return first and second


def in_band(low, high, floor, ceiling, *, rounded=True):
    return both_grades(at_least(low, floor, rounded=rounded), at_most(high, ceiling, rounded=rounded))


def pgood_low_until(first_assertion, high, floor, logic_v, *, rounded, rounded_trip):
    if first_assertion is not None:
        return at_least(first_assertion, floor, rounded=rounded_trip)
    reached_high = at_least(high, logic_v, rounded=rounded)
    return None if reached_high is None else not reached_high
