"""Parse the extracted routed capacitance and fail closed against the extraction report."""

from collections import Counter, defaultdict
import math


def read_caps(spice, report, netmap):
    def base(node):
        return "vss" if node in ("vsubs", "0") else netmap[node.split("__")[0]]

    caps, totals, counts = defaultdict(float), defaultdict(float), Counter()
    for line in spice.decode().replace("\n+ ", " ").splitlines():
        if not line.startswith("C") or line.startswith("C$"):
            continue
        name, left, right, value = line.split()
        kind = "coupling" if name.startswith("Ccc") else "ground"
        counts[kind] += 1
        totals[kind] += float(value)
        a, b = base(left), base(right)
        if a != b:
            caps[tuple(sorted((a, b)))] += float(value)
    for kind, count, total in (
        ("ground", "c_count", "total_capacitance_ff"),
        ("coupling", "cc_count", "total_coupling_capacitance_ff"),
    ):
        if counts[kind] != report[count] or not math.isclose(
            totals[kind] * 1e15, report[total], rel_tol=5e-6
        ):
            raise ValueError(
                f"SPICE and extraction report disagree on {kind} capacitance"
            )
    return caps, totals
