"""Select rows for fixed-orientation, already-routed top-level cells."""

import random


def find_rows(children, pins, rotations, gap, channel):
    rng = random.Random(180)
    names = sorted(children)
    sizes = {}
    nets = {}
    for name in names:
        box = children[name].bbox()
        size = box.width(), box.height()
        sizes[name] = size[::-1] if name in rotations else size
        nets[name] = {pin.net for pin in pins[name]}
    minimum_width = max(450_000, max(w for w, _ in sizes.values()))
    best_area = None
    best_plan = None
    for _ in range(6000):
        width_limit = rng.randrange(minimum_width, 1_000_000, 5000)
        jitter = rng.uniform(0, 0.32)
        order = sorted(
            names, key=lambda name: -sizes[name][1] * (1 + jitter * rng.random())
        )
        rows = []
        widths = []
        heights = []
        row_nets = []
        for name in order:
            width, height = sizes[name]
            available = [
                i for i, used in enumerate(widths) if used + gap + width <= width_limit
            ]
            if available:

                def fit(i):
                    spare = width_limit - widths[i] - gap - width
                    shared = len(nets[name] & row_nets[i])
                    return max(0, height - heights[i]), spare - 3000 * shared

                i = min(available, key=fit)
                rows[i].append(name)
                widths[i] += gap + width
                heights[i] = max(heights[i], height)
                row_nets[i].update(nets[name])
            else:
                rows.append([name])
                widths.append(width)
                heights.append(height)
                row_nets.append(nets[name].copy())
        height = sum(heights) + sum(channel(len(ns)) for ns in row_nets[:-1])
        # Include a margin for spines and top ports in the selection score.
        area = (max(widths) + 30_000) * (height + 20_000)
        if best_area is None or area < best_area:
            best_area, best_plan = area, rows
    return best_plan
