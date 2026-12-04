"""Rank fixed-orientation MaxRects placements by device enclosure and electrical wire length."""

import argparse
from functools import partial
from pathlib import Path
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
from klayout import db
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from scipy.sparse.csgraph import minimum_spanning_tree
from route_placement import HERE, prepare, Placement, units, envelope


def search(ready, names, out, *, variant, columns):
    parts = []
    for reserved, members, dx, dy in ready:
        # Localize to the reserved lower-left corner without changing orientation.
        parts.append(
            (
                reserved.width(),
                reserved.height(),
                [(n, c, t, dx - reserved.left, dy - reserved.bottom, p) for n, c, t, p in members],
            )
        )

    def device_names(part):
        return {m[0] for m in part[-1]}

    def stack(pairs, gap=1000):
        nonlocal parts
        selected = []
        for tag in pairs:
            part = next(p for p in parts if tag in device_names(p))
            selected.append(part)
            parts.remove(part)
        width = max(p[0] for p in selected)
        height = 0
        members = []
        for _, h, group in selected:
            members.extend((n, c, tr, x, y + height, pins) for n, c, tr, x, y, pins in group)
            height += h + gap
        parts.append((width, height - gap, members))

    if variant == "compact":
        stack(["XCORE_XP1_XM", "XCORE_XN1_XM"])
    for stem in ("XTRUEOUT", "XCOMPOUT"):
        if variant != "free":
            stack([f"XCORE_XOSC_{stem}_XP", f"XCORE_XOSC_{stem}_XN"])
    rows = []
    terminals = []
    for i, (w, h, ms) in enumerate(parts):
        box = db.Box()
        pins = []
        for n, c, tr, x, y, ports in ms:
            transform = db.Trans(x, y) * tr
            box += envelope(p.box for p in units(Placement(c, transform, c.name), names))
            for _, net, _, pos in ports:
                q = transform * pos
                pins.append((net, q.x, q.y, n))
        terminals.append(pins)
        vals = [w, h, 0, box.left, box.bottom, box.right, box.top]
        assert all(v % 5 == 0 for v in vals)
        rows.append(" ".join(str(v // 5) for v in vals))
    (out / "sizes.txt").write_text("\n".join(rows) + "\n")
    exe = out / "search"
    subprocess.run(["c++", "-O3", "-std=c++17", str(HERE / "maxrects.cpp"), "-o", str(exe)], check=True)
    groups = defaultdict(list)
    for i, (w, h, ms) in enumerate(parts):
        if len(ms) == 1 and ms[0][1].name.startswith("PACK_"):
            groups[w, h].append(i)
    full = max(groups.values(), key=len)
    banks = ["XCA", "XCB", "XCO"]
    targets = {"XCA": {"cfa", "cfa_clk"}, "XCB": {"cfb", "cfb_clk"}, "XCO": {"vout"}}

    def trial(seed):
        file = out / f"positions-{seed}"
        r = subprocess.run([exe, out / "sizes.txt", "512", str(seed), file, "0"])
        if r.returncode == 3:
            return None
        r.check_returncode()
        lines = file.read_text().splitlines()
        tr, area = map(int, lines[0].split())
        place = np.array([list(map(int, s.split())) for s in lines[1:]], dtype=int) * 5
        # Assign identical six-capacitor packets to nearby sites. Keep both flying banks equally sized.
        origins = []
        for bank in banks:
            roots = []
            for i, terms in enumerate(terminals):
                if i in full:
                    continue
                for net, x, y, dev in terms:
                    if net in targets[bank] and dev not in banks:
                        roots.append(place[i] + [x, y])
            origins.append(np.array(roots) / 1000)
        centres = (place[full] + np.array(parts[full[0]][:2]) // 2) / 1000
        weights = np.column_stack([cdist(centres, q, metric="cityblock").mean(axis=1) for q in origins])
        bank_ids = np.array([banks.index(parts[i][-1][0][0]) for i in full])
        rng = np.random.default_rng(seed)
        best = float("inf")
        # Balance access distance and bank diameter using capacity-constrained median assignment.
        for repeat in range(12):
            med = centres[rng.choice(len(centres), 3, replace=False)]
            for iteration in range(12):
                cost = 0.65 * weights + cdist(centres, med, metric="cityblock")
                ii, jj = linear_sum_assignment(cost[:, bank_ids])
                labels = bank_ids[jj]
                new = np.array([np.median(centres[labels == n], axis=0) for n in range(3)])
                if np.all(new == med):
                    break
                med = new
            score = cost[ii, labels].sum()
            if score < best:
                best = score
                perm = jj.copy()
        prior = place[full].copy()
        for j, k in enumerate(perm):
            place[full[k]] = prior[j]
        bynet = defaultdict(list)
        for i, pins in enumerate(terminals):
            for n, x, y, _ in pins:
                bynet[n].append((place[i] + [x, y]) / 1000)
        weights2 = {"cfa": 3, "cfb": 3, "cfa_clk": 3, "cfb_clk": 3, "vout": 2, "xcore.vr": 1.5, "vdd": 1.5}
        lengths = {n: float(minimum_spanning_tree(cdist(q, q, "cityblock")).sum()) for n, q in bynet.items()}
        score = sum(lengths[n] * weights2.get(n, 1) for n in lengths) + max(0, area * 25e-6 - 508000) * 2
        witness = {}
        for i, (_, _, ms) in enumerate(parts):
            for n, c, _, x, y, _ in ms:
                key = c.name if c.name.startswith("PACK_") else n
                witness[key] = [int(place[i, 0] + x), int(place[i, 1] + y)]
        return (
            score,
            {
                "seed": seed,
                "trial": tr,
                "variant": variant,
                "columns": columns,
                "area_um2": area * 25e-6,
                "tree_length_um": lengths,
                "translations": witness,
            },
        )

    out.mkdir(exist_ok=True)
    with ThreadPoolExecutor(8) as pool:
        results = sorted((r for r in pool.map(trial, range(1, 193)) if r is not None), key=lambda r: r[0])
    for i, (score, data) in enumerate(results[:5]):
        (out / ("route-plan.json" if i == 0 else f"alternative-{i}.json")).write_text(
            json.dumps(data, indent=2) + "\n"
        )
        print(i, data["seed"], data["area_um2"], round(sum(data["tree_length_um"].values())), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("variant", choices=("compact", "clock", "free"), nargs="?", default="compact")
    cli.add_argument(
        "--columns", type=int, choices=(1, 2, 3, 6), default=2, help="native capacitor units per packet row"
    )
    args = cli.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    prepare(
        args.output, search=partial(search, variant=args.variant, columns=args.columns), columns=args.columns
    )
