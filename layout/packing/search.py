"""Search translation-only floorplans of the actual device instances in a source GDS."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from klayout import db

HERE = Path(__file__).resolve().parent
GRID = 5
CONDUCTORS = {21, 22, 30, 33, 34, 35, 36, 38, 40, 41, 42, 46, 81}
MODES = ("abut", "separate", "shared", "spaced", "guarded", "matched")
PACKET_MODES = {"shared", "spaced", "guarded", "matched"}


@dataclass
class Placement:
    cell: object
    transform: object
    path: str

    @property
    def box(self):
        return self.transform * self.cell.bbox()


def instances(cell, transform, path):
    counts = Counter()
    for inst in cell.each_inst():
        for relative in inst.cell_inst.each_trans():
            name = inst.cell.name
            yield Placement(inst.cell, transform * relative, f"{path}/{name}[{counts[name]}]")
            counts[name] += 1


def units(root, names):
    if root.cell.name in names:
        yield root
    else:
        for child in instances(root.cell, root.transform, root.path):
            yield from units(child, names)


def envelope(boxes):
    box = db.Box()
    for other in boxes:
        box += other
    return box


def projection(layout, top, box, conductors_only=False):
    drawn = db.Region()
    for index in layout.layer_indexes():
        info = layout.get_info(index)
        if not conductors_only or (info.datatype == 0 and info.layer in CONDUCTORS):
            drawn += db.Region(top.begin_shapes_rec(index)).merged()
    empty = (db.Region(box) - drawn).area()
    return {"open_um2": empty * layout.dbu**2, "open_fraction": empty / box.area()}


def capacitor_packets(layout, bank, parts, columns):
    # Each packet joins at most six existing 40 x 40 um top plates from the same bank.
    # Their common bottom electrode therefore serves at most 9600 um² of active capacitor.
    cell = parts[0].cell
    box = cell.bbox()
    if any(p.cell != cell or p.transform.rot != 0 for p in parts):
        raise ValueError(f"{bank} requires an orientation-preserving packet template")
    m4 = layout.layer(46, 0)
    m5 = layout.layer(81, 0)
    bottom = db.Region(cell.shapes(m4)).bbox()
    active = db.Region(cell.shapes(layout.layer(75, 0))).bbox()
    for start in range(0, len(parts), 6):
        group = layout.create_cell(f"PACK_{bank}_{start}")
        chunk = parts[start : start + 6]
        for i, part in enumerate(chunk):
            col, row = i % columns, i // columns
            pitch_y = box.height() + 250  # Keep each original pickup outside the next active plate’s 1.06 um halo.
            x, y = col * box.width(), row * pitch_y
            group.insert(db.CellInstArray(part.cell.cell_index(), db.Trans(x, y)))
            if col:
                cy = y + active.center().y
                group.shapes(m5).insert(
                    db.Box(x + active.right - box.width(), cy - 1000, x + active.left, cy + 1000)
                )
            if row:
                if not col:
                    cx = x + active.left + active.width() * 3 // 4
                    group.shapes(m5).insert(
                        db.Box(cx - 1000, y + active.top - pitch_y, cx + 1000, y + active.bottom)
                    )
        # Extend the native bottom electrodes into one plate per connected packet.
        # The last partial row carries metal only underneath its own capacitor sites.
        for start_col in range(0, len(chunk), columns):
            row = start_col // columns
            count = min(columns, len(chunk) - start_col)
            y = row * pitch_y
            lower = y + bottom.bottom if not row else y - pitch_y + bottom.top
            group.shapes(m4).insert(
                db.Box(bottom.left, lower, (count - 1) * box.width() + bottom.right, y + bottom.top)
            )
        yield Placement(group, db.Trans(), f"{bank}: {start}..{start + len(chunk) - 1}"), 600


def blocks(layout, root, names, mode, columns, core_halo=1000):
    leaves = list(units(root, names))
    if mode in ("abut", "separate"):
        return [(p, 600 if mode == "separate" and p.cell.name.startswith("MIM_") else 0) for p in leaves]
    pieces = []
    for child in instances(root.cell, root.transform, root.path):
        if child.cell.name in ("XCA", "XCB", "XCO"):
            pieces.extend(capacitor_packets(layout, child.cell.name, list(units(child, names)), columns))
            continue
        if mode in ("shared", "spaced"):
            pieces.extend(
                (p, 600 if p.cell.name.startswith("MIM_") else core_halo if mode == "spaced" else 0)
                for p in units(child, names)
            )
            continue

        amps = {"XCORE_XREF_XCTL", "XCORE_XDRV_XERR", "XCORE_XSH_XERR"}

        def collect(p):
            children = list(instances(p.cell, p.transform, p.path))
            # Preserve routed device arrays, their native pins and contacted guard rings. Keep entire OTAs rigid.
            if (
                (mode == "guarded" and p.cell.name in amps)
                or p.cell.name in names
                or all(c.cell.name in names for c in children)
            ):
                if (
                    mode == "matched"
                    and len(children) == 1
                    and children[0].cell.name.startswith(("PNP_", "PPOLYF_"))
                ):
                    p = children[0]
                pieces.append((p, core_halo if mode == "matched" else 1000))
                return
            matched = []
            n = p.cell.name
            if n in {"XCORE", "XCORE_XREF", "XCORE_XPG"} | amps:
                matched.extend([("XP1", "XP2", "XP3"), ("XN1", "XN2")])
            if n == "XCORE_XREF":
                matched.append(("XSMALL", *(f"XLARGE{i}" for i in range(8))))
            for siblings in matched:
                batch = [c for c in children if c.cell.name.removeprefix(n + "_") in siblings]
                if len(batch) < 2:
                    continue
                group = layout.create_cell(f"PAIR_{n}_{siblings[0]}")
                for c in batch:
                    member = c
                    if mode == "matched":
                        # A single-device wrapper adds access wiring. Retain the underlying routed
                        # MOS cell (including its ring) or native bipolar while freeing its wrapper.
                        while member.cell.name not in names:
                            inner = list(instances(member.cell, member.transform, member.path))
                            if len(inner) != 1:
                                break
                            if inner[0].cell.name in names and inner[0].cell.name.startswith(("NFET_", "PFET_")):
                                break
                            member = inner[0]
                    group.insert(db.CellInstArray(member.cell.cell_index(), member.transform))
                    children.remove(c)
                pieces.append((Placement(group, db.Trans(), group.name), core_halo if mode == "matched" else 1000))
            for child in children:
                collect(child)

        collect(child)
    if mode == "matched":
        m4 = layout.layer(46, 0)
        pieces = [(p, max(halo, 600) if not p.cell.bbox_per_layer(m4).empty() else halo) for p, halo in pieces]
    return pieces


def fingerprint(items):
    return Counter((p.cell.name, p.transform.rot, p.box.width(), p.box.height()) for p in items)


def placement_floor(layout, pieces, names):
    """Lower bound for open area with the stated halos before adding inter-block metal.

    Let S be the sum of disjoint halo rectangle areas and A = W H the device
    enclosure. Every halo lies within that enclosure enlarged by its maximum
    protrusion at each edge. Consequently S <= A + dx H + dy W + dx dy.
    For fixed A the right side is convex in W. Its maximum lies at Wmin or
    at A/Hmin, which gives the two candidate bounds on A below.
    """
    reserved = drawn = width = height = 0
    left = right = bottom = top = 0
    mask_areas = {}
    for p, halo in pieces:
        cell = p.cell
        if cell.cell_index() not in mask_areas:
            blank = projection(layout, cell, cell.bbox())["open_um2"]
            mask_areas[cell.cell_index()] = cell.bbox().area() - round(blank / layout.dbu**2)
        drawn += mask_areas[cell.cell_index()]
        device = envelope(u.box for u in units(p, names))
        box = p.box.enlarged(halo)
        reserved += box.area()
        left, right = max(left, device.left - box.left), max(right, box.right - device.right)
        bottom, top = max(bottom, device.bottom - box.bottom), max(top, box.top - device.top)
        width, height = max(width, device.width()), max(height, device.height())
    dx, dy = left + right, bottom + top
    area = min(
        (reserved - dy * width - dx * dy) / (1 + dx / width),
        (reserved - dx * height - dx * dy) / (1 + dy / height),
    )
    return max(0.0, 1 - drawn / area)


def location(p):
    return p.cell.name, p.transform.rot, p.box.left, p.box.bottom, p.box.width(), p.box.height()


def run(args):
    layout = db.Layout()
    layout.read(str(args.stream))
    record = json.loads(args.record.read_text())
    digest = hashlib.sha256(args.stream.read_bytes()).hexdigest()
    expected_hash = record["gds_sha256"] if "gds_sha256" in record else record["stream"]["sha256"]
    if digest != expected_hash or layout.dbu != 0.001:
        raise ValueError("source GDS must match its layout record and use 1 nm database units")
    root = Placement(layout.cell(record["cell"]), db.Trans(), record["cell"])
    names = {u["cell"] for u in record["unit_pcells"]}
    original = list(units(root, names))
    if Counter(p.cell.name for p in original) != Counter(
        {u["cell"]: u["instances"] for u in record["unit_pcells"]}
    ):
        raise ValueError("source hierarchy and inventory disagree")
    pieces = blocks(layout, root, names, args.mode, args.columns, args.core_halo_nm)
    if fingerprint(original) != fingerprint(u for p, _ in pieces for u in units(p, names)):
        raise ValueError("packet construction changed device dimensions, orientations, or counts")
    args.output.mkdir(parents=True, exist_ok=True)
    configuration = {
        "columns": args.columns if args.mode in PACKET_MODES else None,
        "core_halo_nm": args.core_halo_nm if args.mode in ("spaced", "matched") else None,
    }
    budget = {"seeds": args.seeds, "trials_per_seed": args.trials, "max_width_um": args.max_width_um or None}
    if args.replay:
        witness = json.loads(args.replay.read_text())
        if witness["source_sha256"] != digest or witness["mode"] != args.mode:
            raise ValueError("witness source or placement model differs")
        if witness["configuration"] != configuration:
            raise ValueError("witness and requested packet geometry or clearance differ")
        budget = witness["search_budget"]
        coords = []
        for (piece, _), (path, dx, dy) in zip(pieces, witness["translations_nm"], strict=True):
            if path != piece.path or dx % GRID or dy % GRID:
                raise ValueError(f"invalid translation for {piece.path}")
            coords.append(((piece.box.left + dx) // GRID, (piece.box.bottom + dy) // GRID))
        area, seed, trial = witness["packing_area_grid2"], witness["winning_seed"], witness["winning_trial"]
    else:
        area, seed, trial, coords = search(args, pieces, names)

    top = layout.create_cell("PACKING_" + args.mode.upper())

    occupied = db.Region()
    entries = []
    expected = Counter()
    for (piece, halo), (gx, gy) in zip(pieces, coords, strict=True):
        b = piece.box
        dx, dy = gx * GRID - b.left, gy * GRID - b.bottom
        delta = db.Trans(dx, dy)
        reserved = db.Region(delta * b.enlarged(halo))
        if not (occupied & reserved).is_empty():
            raise ValueError(f"overlapping placement for {piece.path}")
        occupied += reserved
        top.insert(db.CellInstArray(piece.cell.cell_index(), delta * piece.transform))
        entries.append([piece.path, dx, dy])
        for u in units(piece, names):
            expected[location(Placement(u.cell, delta * u.transform, u.path))] += 1
    opts = db.SaveLayoutOptions()
    opts.select_cell(top.cell_index())
    opts.gds2_write_timestamps = False
    candidate = args.output / "placement.gds"
    layout.write(str(candidate), opts)
    check = db.Layout()
    check.read(str(candidate))
    top = check.top_cell()
    moved = list(units(Placement(top, db.Trans(), top.name), names))
    if fingerprint(moved) != fingerprint(original):
        raise ValueError("written GDS changed a device count, size or orientation")
    if Counter(location(p) for p in moved) != expected:
        raise ValueError("a streamed device disagrees with its expected translation")
    bounds = envelope(p.box for p in moved)
    if bounds.area() != area * GRID**2:
        raise ValueError("GDS and solver disagree on the device enclosure")
    rects = db.Region()
    for p in moved:
        rects.insert(p.box)
    baseline = envelope(p.box for p in original)
    result = {
        "mode": args.mode,
        "columns_per_packet": args.columns if args.mode in PACKET_MODES else None,
        "core_halo_nm": args.core_halo_nm if args.mode in ("spaced", "matched") else None,
        "source_sha256": digest,
        "gds_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
        "device_count": len(moved),
        "packing_rectangles": len(pieces),
        **budget,
        "winning_seed": seed,
        "winning_trial": trial,
        "bounds_um": [v * check.dbu for v in (bounds.left, bounds.bottom, bounds.width(), bounds.height())],
        "rectangle_open_fraction": (db.Region(bounds) - rects).area() / bounds.area(),
        "placement_only_lower_bound": placement_floor(layout, pieces, names),
        "polygons": projection(check, top, bounds),
        "conductors": projection(check, top, bounds, True),
        "source_device_bounds": projection(layout, root.cell, baseline),
    }
    (args.output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    witness = {
        "source_sha256": digest,
        "mode": args.mode,
        "winning_seed": seed,
        "winning_trial": trial,
        "packing_area_grid2": area,
        "configuration": configuration,
        "search_budget": budget,
        "translations_nm": entries,
    }
    (args.output / "translations.json").write_text(json.dumps(witness, separators=(",", ":")) + "\n")
    print(json.dumps(result), flush=True)


def search(args, pieces, names):
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        binary = temp / "maxrects"
        subprocess.run(["c++", "-std=c++17", "-O3", str(HERE / "maxrects.cpp"), "-o", str(binary)], check=True)
        data = temp / "input"
        rows = []
        for p, halo in pieces:
            box = p.box
            dev = envelope(u.box for u in units(p, names))
            vals = (
                box.width(),
                box.height(),
                halo,
                dev.left - box.left,
                dev.bottom - box.bottom,
                dev.right - box.left,
                dev.top - box.bottom,
            )
            if any(v % GRID for v in vals):
                raise ValueError(f"off-grid packet dimensions: {p.path}")
            rows.append(" ".join(str(v // GRID) for v in vals))
        data.write_text("\n".join(rows) + "\n")

        def batch(seed):
            path = temp / f"result-{seed}"
            result = subprocess.run(
                [binary, data, str(args.trials), str(seed), path, str(round(args.max_width_um * 1000 / GRID))]
            )
            if result.returncode == 3:
                return None
            result.check_returncode()
            lines = path.read_text().splitlines()
            trial, area = map(int, lines[0].split())
            return area, seed, trial, [tuple(map(int, row.split())) for row in lines[1:]]

        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            winners = [v for v in pool.map(batch, range(1, args.seeds + 1)) if v is not None]
        if not winners:
            raise ValueError("no complete packing in the requested search")
        area, seed, trial, coords = min(winners)

        return area, seed, trial, coords


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stream", type=Path, default=HERE.parent / "charge_pump.gds")
    parser.add_argument("--record", type=Path, default=HERE.parent / "record.json")
    parser.add_argument(
        "--replay", type=Path, help="rebuild a saved translation witness without running the search"
    )
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--mode", choices=MODES, required=True)
    parser.add_argument("--columns", choices=(1, 2, 3, 6), type=int, default=3)
    parser.add_argument("--seeds", type=int, default=12)
    parser.add_argument("--trials", type=int, default=1024)
    parser.add_argument(
        "--core-halo-nm", type=int, default=1000, help="per-side clearance for non-MIM devices in spaced mode"
    )
    parser.add_argument(
        "--max-width-um",
        type=float,
        default=0,
        help="search width limit in um (default 1.65 times square root of reserved area)",
    )
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if min(args.seeds, args.trials, args.jobs) < 1:
        parser.error("search budgets must be positive")
    if args.core_halo_nm < 0 or args.core_halo_nm % GRID or args.max_width_um < 0:
        parser.error("use nonnegative clearance on the 5 nm grid and a nonnegative width limit")
    run(args)
