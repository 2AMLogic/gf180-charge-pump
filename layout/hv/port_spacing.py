"""The distance between the ``vout`` net's metal and the 3.3 V ports' metal, measured in the macro.

``DIELECTRIC_UM`` is the interlevel dielectric under each metal (um), the vertical distance between
neighbouring metals in the PDK's 2.5D stack macro, libs.tech/klayout/tech/d25/gf180mcu.lyd25 at
open_pdks f6eeac7.
"""

from klayout import db

STACK = ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5")
DIELECTRIC_UM = {"Metal2": 0.60, "Metal3": 0.60, "Metal4": 0.60, "Metal5": 0.90}


def least_gap(first: db.Region, second: db.Region) -> int:
    """The least lateral distance (dbu) between two regions of one layer.

    The least ``d`` at which ``first`` touches ``second`` grown by ``d`` in every direction: the
    edge-to-edge space of two shapes side by side, and 0 where they touch or overlap.
    """
    first, second = first.merged(), second.merged()
    if not first.interacting(second).is_empty():
        return 0
    low, high = 0, 1000
    while first.interacting(second.sized(high)).is_empty():
        low, high = high, high * 2
    while high - low > 1:
        mid = (low + high) // 2
        if first.interacting(second.sized(mid)).is_empty():
            low = mid
        else:
            high = mid
    return high


def vout_spacing(
    l2n, circuit, layers: dict, pins: list[dict], low_voltage, dbu: float
) -> dict:
    """Distances from ``vout`` to the ``low_voltage`` ports, measured in the flat macro.

    ``l2n`` has extracted ``circuit`` with abutting shapes of one layer joined. ``port_gap_um`` is
    the edge-to-edge space between the ``vout`` port and the nearest low-voltage port.
    ``same_layer_gap_um`` gives, per metal, the least lateral space between the metal of the net the
    ``vout`` port labels and the metal of the low-voltage ports' nets (``to_ports``, no smaller than
    the true space, should a port's net be split into islands) and of every other net (``to_any_net`',
    no larger). ``plan_overlap_um2`` gives, for each pair of neighbouring metals, the area over which
    a ``vout`` shape on one lies across a low-voltage port's shape on the other, with nothing but the
    interlevel dielectric, ``dielectric_um``, between them.
    """
    nets = list(circuit.each_net())
    shapes = {
        name: [l2n.shapes_of_net(net, layers[name], True).merged() for net in nets]
        for name in STACK
    }
    vout = next(i for i, net in enumerate(nets) if net.name == "vout")
    ports = [i for i, net in enumerate(nets) if net.name in low_voltage]

    def gaps(name: str) -> dict:
        vout_shapes = shapes[name][vout]
        return {
            "to_ports": least_gap(
                vout_shapes, sum((shapes[name][i] for i in ports), start=db.Region())
            ),
            "to_any_net": least_gap(
                vout_shapes,
                sum(
                    (region for i, region in enumerate(shapes[name]) if i != vout),
                    start=db.Region(),
                ),
            ),
        }

    def overlap(lower: str, upper: str) -> float:
        across = db.Region()
        for i in ports:
            across += shapes[lower][vout] & shapes[upper][i]
            across += shapes[upper][vout] & shapes[lower][i]
        return across.merged().area() * dbu**2

    (port,) = [pin for pin in pins if pin["name"] == "vout"]
    nearest = min(
        (
            (least_gap(db.Region(port["box_dbu"]), db.Region(pin["box_dbu"])), pin["name"])
            for pin in pins
            if pin["name"] != "vout"
        ),
        key=lambda row: row[0],
    )
    return {
        "port_gap_um": round(nearest[0] * dbu, 3),
        "nearest_port": nearest[1],
        "same_layer_gap_um": {
            name: {key: round(value * dbu, 4) for key, value in gaps(name).items()}
            for name in STACK
        },
        "plan_overlap_um2": {
            f"{lower}|{upper}": round(overlap(lower, upper), 3)
            for lower, upper in zip(STACK, STACK[1:], strict=False)
        },
        "dielectric_um": {upper: DIELECTRIC_UM[upper] for upper in STACK[1:]},
    }
