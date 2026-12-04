"""Import multi-layer detailed routes and retain each subcircuit's own electrical connectivity."""

from collections import defaultdict
from dataclasses import dataclass, field
import heapq
import json
from pathlib import Path
import re
import sys
import tempfile

from klayout import db
from route_placement import prepare, abstract, rectangles, design, pdk_path

STACK = (34, 35, 36, 38, 42)


@dataclass
class Vertex:
    geom: list
    owner: str = ""
    pin: object = None
    neighbors: set = field(default_factory=set)


class Network:
    def __init__(self):
        self.nodes = []
        self.buckets = defaultdict(list)

    def add(self, geom, owner="", pin=None):
        idx = len(self.nodes)
        v = Vertex(geom, owner, pin)
        self.nodes.append(v)
        for z, r in geom:
            for i in range(r.left // 10000, r.right // 10000 + 1):
                for j in range(r.bottom // 10000, r.top // 10000 + 1):
                    for k in (z - 1, z, z + 1):
                        for other, b in self.buckets.get((k, i, j), ()):
                            if other != idx and r.touches(b):
                                v.neighbors.add(other)
                                self.nodes[other].neighbors.add(idx)
                    self.buckets[z, i, j].append((idx, r))
        return idx

    def tree(self, ends):
        if len(ends) < 2:
            return set()
        root = min(ends)
        distance = {root: 0}
        parent = {}
        queue = [(0, root)]
        missing = set(ends)
        while queue:
            cost, v = heapq.heappop(queue)
            if cost != distance[v]:
                continue
            missing.discard(v)
            if not missing:
                break
            for u in sorted(self.nodes[v].neighbors):
                penalty = 150 if self.nodes[u].owner and u not in ends else 1
                if cost + penalty < distance.get(u, float("inf")):
                    distance[u] = cost + penalty
                    parent[u] = v
                    heapq.heappush(queue, (cost + penalty, u))
        if missing:
            raise ValueError(
                f"missing physical route between {self.nodes[root].owner} and {[self.nodes[u].owner for u in missing]}"
            )
        nodes = {root}
        for u in ends:
            while u not in nodes:
                nodes.add(u)
                u = parent[u]
        return nodes


def read_nets(layout, routed):
    tech = pdk_path()
    source = routed.read_text()
    section = re.search(r"^NETS \d+ ;\n(.*?)^END NETS", source, re.M | re.S)
    if section is None:
        raise ValueError("Missing DEF NETS section")
    nets = re.findall(r"^\s*-\s+(\S+)\s+(.*?;)(?=\s*(?:-|\Z))", section[1], re.M | re.S)
    if not nets:
        raise ValueError("Detailed DEF has no NETS section")
    # Only the routes are imported. The native GDS already contains the devices and pads.
    header = re.sub(
        r"^(?:COMPONENTS .*?^END COMPONENTS|PINS .*?^END PINS)\s*",
        "",
        source[: section.start()],
        flags=re.M | re.S,
    )
    conf = db.LEFDEFReaderConfiguration()
    conf.dbu = 0.001
    conf.lef_files = [str(next(tech.glob("libs.ref/gf180mcu_fd_sc_mcu7t5v0/techlef/*nom.tlef")))]
    conf.map_file = str(tech / "libs.tech/klayout/tech/gf180mcu.map")
    conf.net_property_name = "net"
    conf.joined_paths = False
    opts = db.LoadLayoutOptions()
    opts.lefdef_config = conf
    graphs = {}
    with tempfile.TemporaryDirectory() as tmp:
        one = Path(tmp) / "one.def"
        for net, body in nets:
            routes = body[body.index("+ ROUTED") :]
            one.write_text(header + f"NETS 1 ;\n- {net} {routes}\nEND NETS\nEND DESIGN\n")
            routed_layout = db.Layout()
            routed_layout.read(str(one), opts)
            c = routed_layout.top_cell()
            if routed_layout.dbu != layout.dbu:
                raise ValueError("route and source DBUs differ")
            graph = Network()
            for z, number in enumerate(STACK):
                li = routed_layout.find_layer(number, 0)
                for shape in c.shapes(li).each():
                    if shape.property("net") != net or shape.is_text():
                        continue
                    for b in rectangles(db.Region(shape.polygon)):
                        graph.add([(z, b)])
            for inst in c.each_inst():
                if not inst.cell.name.startswith("VIA_"):
                    continue
                # Physically separate cut arrays remain one conductor through their via landings.
                conductors = []
                for z, number in enumerate(STACK):
                    li = routed_layout.find_layer(number, 0)
                    reg = db.Region(inst.cell.begin_shapes_rec(li)).transformed(inst.trans)
                    conductors.extend((z, b) for b in rectangles(reg))
                if conductors:
                    graph.add(conductors)
            graphs[net] = graph
    return graphs


def attach(directory, routed, output, power=True):
    layout, top, macros, _ = prepare(directory)
    graphs = read_nets(layout, routed)
    endpoints = defaultdict(lambda: defaultdict(set))
    native = defaultdict(lambda: defaultdict(set))
    terms = defaultdict(dict)
    for m in macros:
        b, pins, _, vias = abstract(m, layout)
        origin = db.Trans(b.left, b.bottom)
        dev = m.name.split("_")[1] if m.name.startswith("PACK_") else m.name
        for term, net, owned in pins:
            name = design.label_of(net)
            geometry = []
            for j, reg in enumerate(owned):
                geometry.extend((j * 2, origin * rect) for rect in rectangles(reg))
            for j, via in enumerate(vias):
                cuts = via.interacting(owned[j]).interacting(owned[j + 1])
                geometry.extend((j * 2 + 1, origin * rect) for rect in rectangles(cuts))
            pos = next(
                (m.trans * point for label, _, z, point in m.terminals if label == term and z == 0), None
            )
            idx = graphs[name].add(geometry, dev, pos)
            endpoints[dev][name].add(idx)
            native[dev][name].add(idx)

    if power:
        from power_routes import add_width

        stats = add_width(layout, top, graphs)
        (directory / "power-routes.json").write_text(json.dumps(stats, indent=2) + "\n")
    root, _, _, _ = design.flatten(design.NETLIST.read_text())

    # Each local subcircuit owns a connected subtree for all of its terminals on a net.
    # Preserve needed overlaps where two independent child schematics share a global supply trunk.
    def populate(node):
        name = node.cell_name
        represented = defaultdict(set)
        children = node.devices + node.subs if isinstance(node, design.Node) else []
        for child in children:
            child_geom = populate(child)
            for net, vs in child_geom.items():
                represented[net].update(vs)
            for net, ends in endpoints[child.cell_name].items():
                endpoints[name][net].update(ends)
        cell = layout.cell(name)
        if isinstance(node, design.Device):
            represented.update(native[name])
            if name not in ("XCA", "XCB", "XCO"):
                return represented
        for net, ends in endpoints[name].items():
            graph = graphs[net]
            if name == design.TOP_CELL:
                used = {i for i, v in enumerate(graph.nodes) if not v.owner}
            else:
                used = graph.tree(ends)
            add = used - represented[net]
            for i in sorted(add):
                for z, b in graph.nodes[i].geom:
                    cell.shapes(layout.layer(STACK[z], 0)).insert(b)
            represented[net].update(used)
        if isinstance(node, design.Node) and name != design.TOP_CELL:
            for net in sorted(set(map(design.label_of, node.nets))):
                pos = next(
                    (
                        graphs[net].nodes[i].pin
                        for i in sorted(endpoints[name][net])
                        if graphs[net].nodes[i].pin is not None
                    ),
                    None,
                )
                if pos is None:
                    raise ValueError((name, net, "no Metal1 port"))
                cell.shapes(layout.layer(34, 10)).insert(db.Text(net, pos.x, pos.y))
                terms[name][net] = [pos.x, pos.y]
        return represented

    populate(root)
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    options.select_cell(top.cell_index())
    options.gds2_libname = design.TOP_CELL
    layout.write(str(output), options)
    (directory / "port-locations.json").write_text(json.dumps(terms, indent=2) + "\n")
    print(f"{len(graphs)} nets across {len(terms)} routed subcircuits", flush=True)


if __name__ == "__main__":
    attach(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
