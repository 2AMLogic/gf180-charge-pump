"""Size the pump and supply interconnect at the available metal clearance."""

from klayout import db

POWER_NETS = ("cfa", "cfb", "cfa_clk", "cfb_clk", "vout", "xcore_vr", "vss", "vdd")
STACK = (34, 35, 36, 38, 42)


def add_width(layout, top, graphs):
    base = [db.Region(top.begin_shapes_rec(layout.layer(n, 0))).merged() for n in STACK]
    owned = {}
    for name, net in graphs.items():
        material = [db.Region() for _ in STACK]
        for node in net.nodes:
            for layer, box in node.geom:
                material[layer].insert(box)
        owned[name] = [reg.merged() for reg in material]
        for z, reg in enumerate(owned[name]):
            base[z] += reg
    base = [r.merged() for r in base]
    stats = {}
    for name in POWER_NETS:
        graph = graphs[name]
        metal = owned[name]
        widths = [2000, 0, 4000, 0, 4000]
        extra = [db.Region() for _ in STACK]
        for z in (0, 2, 4):
            space = 350 if z else 300
            block = (base[z] - metal[z]).sized(space)
            for vertex in graph.nodes:
                if vertex.owner or len(vertex.geom) != 1:
                    continue
                layer, box = vertex.geom[0]
                if layer != z:
                    continue
                horizontal = box.width() > box.height()
                long, short = (box.width(), box.height()) if horizontal else (box.height(), box.width())
                if long < 5000 or short >= widths[z]:
                    continue
                mid = 5 * round((box.center().y if horizontal else box.center().x) / 5)
                lo, hi = (box.left, box.right) if horizontal else (box.bottom, box.top)

                def shape(a, b, w):
                    return (
                        db.Box(a, mid - w // 2, b, mid + w // 2)
                        if horizontal
                        else db.Box(mid - w // 2, a, mid + w // 2, b)
                    )

                for w in (widths[z], widths[z] // 2, 1000):
                    if w <= short:
                        continue
                    lane = shape(lo, hi, w)
                    span = []
                    for poly in (block & db.Region(lane)).each():
                        b = poly.bbox()
                        span.append((b.left, b.right) if horizontal else (b.bottom, b.top))
                    start = lo
                    for a, b in sorted(span) + [(hi, hi)]:
                        if a - start >= max(w, 1500):
                            rect = shape(start, a, w)
                            extra[z].insert(rect)
                            vertex.geom.append((z, rect))
                        start = max(start, b)
        # Coalesce same-net notches below the applicable metal spacing, where the
        # surrounding metal already belongs to that net and clears foreign shapes.
        for z in (0, 2, 4):
            reg = (metal[z] + extra[z]).merged()
            spacing = 280 if z else 230
            closure = reg.sized(spacing // 2).sized(-spacing // 2) - reg
            allowed = (base[z] - metal[z]).sized(spacing)
            for piece in closure.each():
                if not (db.Region(piece) & allowed).is_empty():
                    continue
                for simple in db.Region(piece).decompose_trapezoids().each():
                    r = simple.bbox()
                    extra[z].insert(r)
                    graph.add([(z, r)])
        # Redundant cuts only where the existing routed metal encloses the complete new cut.
        count = 0
        for z in (1, 3):
            low = (metal[z - 1] + extra[z - 1]).merged()
            high = (metal[z + 1] + extra[z + 1]).merged()
            landing = (low & high).sized(-300)
            blocked = base[z].sized(290)
            for vertex in graph.nodes:
                if vertex.owner:
                    continue
                cuts = [r for j, r in vertex.geom if j == z]
                if len(cuts) != 1:
                    continue
                c = cuts[0].center()
                for dx, dy in (
                    (600, 0),
                    (-600, 0),
                    (0, 600),
                    (0, -600),
                    (600, 600),
                    (-600, -600),
                    (600, -600),
                    (-600, 600),
                ):
                    x, y = c.x + dx, c.y + dy
                    if (landing & db.Region(db.Box(x - 5, y - 5, x + 5, y + 5))).is_empty():
                        continue
                    cut = db.Box(x - 130, y - 130, x + 130, y + 130)
                    check = db.Region(cut)
                    if not (blocked & check).is_empty():
                        continue
                    blocked += check.sized(290)
                    extra[z].insert(cut)
                    vertex.geom.append((z, cut))
                    count += 1
        stats[name] = {
            "added_metal_um2": sum((extra[z] - base[z]).area() for z in (0, 2, 4)) / 1e6,
            "redundant_cuts": count,
        }
        for z in range(5):
            base[z] = (base[z] + extra[z]).merged()
    return stats
