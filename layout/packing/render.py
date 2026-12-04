"""Render source and trial streams using the exact GDS projection at a common physical scale."""

import argparse
import sys
from pathlib import Path

from klayout import db
import matplotlib.pyplot as plt
from matplotlib.patches import Patch, Rectangle
import numpy as np

from search import Placement, envelope, projection, units
import json


def panel(ax, path, title, names):
    layout = db.Layout()
    layout.read(str(path))
    top = layout.top_cell()
    leaves = list(units(Placement(top, db.Trans(), top.name), names))
    box = envelope(p.box for p in leaves)
    complete = db.Region()
    for index in layout.layer_indexes():
        complete += db.Region(top.begin_shapes_rec(index)).merged()
    masks = {}
    mim = db.Region()
    core = db.Region()
    for p in leaves:
        if p.cell.name not in masks:
            mask = db.Region()
            for index in layout.layer_indexes():
                mask += db.Region(p.cell.begin_shapes_rec(index)).merged()
            masks[p.cell.name] = mask.merged()
        layer = mim if p.cell.name.startswith("MIM_") else core
        layer.insert(masks[p.cell.name].transformed(p.transform))
    pix = 1400
    width, height = (box.width() + pix - 1) // pix, (box.height() + pix - 1) // pix
    rgb = np.ones((height, width, 3))
    for mask, color in [(complete, "26323e"), (core, "a4532c"), (mim, "277a80")]:
        alpha = np.array(mask.merged().rasterize(box.p1, db.Vector(pix, pix), width, height)) / pix**2
        alpha = alpha.clip(0, 1)[..., None]
        rgb = rgb * (1 - alpha) + np.array(list(bytes.fromhex(color))) / 255 * alpha
    w, h = box.width() * layout.dbu, box.height() * layout.dbu
    ax.imshow(
        rgb,
        origin="lower",
        extent=(0, width * pix * layout.dbu, 0, height * pix * layout.dbu),
        interpolation="nearest",
    )
    ax.add_patch(Rectangle((0, 0), w, h, fill=False, linewidth=0.7, edgecolor="#2c3740"))
    fraction = projection(layout, top, box)["open_fraction"]
    ax.set_title(
        f"{title}\n{100 * fraction:.2f}% open   ·   {w:,.2f} × {h:,.2f} µm", loc="left", fontsize=10, pad=6
    )
    ax.set(aspect="equal", anchor="SW")
    ax.axis("off")
    return w, h


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "record", "output"):
        cli.add_argument("--" + name, required=True, type=Path)
    for name in ("abut", "spaced", "matched", "routed"):
        cli.add_argument("--" + name, type=Path)
    args = cli.parse_args()
    names = {u["cell"] for u in json.loads(args.record.read_text())["unit_pcells"]}
    if args.routed:
        fig, axes = plt.subplots(1, 2, figsize=(12.8, 5.4))
        fig.subplots_adjust(left=0.03, right=0.984, top=0.77, bottom=0.12, wspace=0.05)
        fig.suptitle(
            "GF180 5 V charge pump  |  Routed layout", x=0.03, y=0.97, ha="left", fontweight="bold", fontsize=19
        )
        fig.text(
            0.03,
            0.885,
            "Same physical scale. The outline encloses all 564 devices. White inside it is open on every layer.",
            fontsize=10,
        )
        pairs = [(args.source, "Original placement"), (args.routed, "Randomized MaxRects placement")]
        sizes = [panel(ax, path, title, names) for ax, (path, title) in zip(axes, pairs, strict=True)]
        for ax in axes:
            ax.set(xlim=(-6, max(w for w, _ in sizes) + 12), ylim=(-7, max(h for _, h in sizes) + 10))
        fig.legend(
            handles=[
                Patch(color="#277a80", label="MIM capacitors"),
                Patch(color="#a4532c", label="Other devices"),
                Patch(color="#26323e", label="Routing and guard rings"),
            ],
            loc="lower left",
            bbox_to_anchor=(0.025, 0.012),
            ncols=3,
            frameon=False,
            fontsize=9,
        )
        fig.savefig(args.output, dpi=155, facecolor="white")
        sys.exit(0)
    if not all((args.abut, args.spaced, args.matched)):
        cli.error("supply --routed or all three placement trials")
    fig, axes = plt.subplots(2, 2, figsize=(12.5, 8.8))
    fig.subplots_adjust(left=0.026, right=0.985, top=0.86, bottom=0.055, hspace=0.19, wspace=0.03)
    fig.suptitle(
        "GF180 charge pump  |  Fixed-orientation MaxRects",
        x=0.026,
        y=0.975,
        ha="left",
        fontweight="bold",
        fontsize=19,
    )
    fig.text(
        0.026,
        0.919,
        "564 original devices at one scale. White inside an outline is open across all GDS layers.",
        fontsize=10,
    )
    sizes = []
    for ax, (path, title) in zip(
        axes.flat,
        [
            (args.source, "Routed source"),
            (args.abut, "Device boxes allowed to touch"),
            (args.spaced, "Shared capacitor electrodes and device clearance"),
            (args.matched, "Original MOS guard rings and matched pairs retained"),
        ],
        strict=True,
    ):
        sizes.append(panel(ax, path, title, names))
    for ax in axes.flat:
        ax.set(xlim=(-6, max(w for w, _ in sizes) + 12), ylim=(-7, max(h for _, h in sizes) + 10))
    fig.legend(
        handles=[
            Patch(color="#277a80", label="MIM capacitors"),
            Patch(color="#a4532c", label="Other devices"),
            Patch(color="#26323e", label="Local metal, rings and routing"),
        ],
        loc="lower left",
        bbox_to_anchor=(0.021, 0.002),
        ncols=3,
        frameon=False,
        fontsize=9,
    )
    fig.savefig(args.output, dpi=155, facecolor="white")
