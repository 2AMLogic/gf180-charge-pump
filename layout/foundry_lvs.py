"""GF180D foundry LVS references for layout generation and macro export."""

if __package__:
    from . import generate_layout as g
else:  # The HV generator imports directly from the layout directory.
    import generate_layout as g


def foundry_reference(devices, ports, top: str, source_rel: str) -> str:
    """Render flattened SPICE instances in the GF180D foundry LVS runset dialect."""
    rows = [
        f"* GF180D native LVS reference from {source_rel}",
        f".subckt {top} {' '.join(ports)}",
    ]
    for device in devices:
        nets = " ".join(g.label_of(net) for net in device.nets)
        kind = g.MODELS[device.model][0]
        size = f"L={device.length:g}u W={device.width:g}u"
        for index in range(device.m):
            name = f"{device.cell_name}_{index}"
            if kind in ("mos", "ldmos"):
                card = f"M{name} {nets} {device.model} {size}"
            elif kind == "res":
                resistance = device.length / device.width * 1000
                card = f"R{name} {nets} {device.model} {size} R={resistance:g}"
            elif kind == "mim":
                capacitance = device.width * device.length * 2e-15
                card = f"C{name} {nets} cap_mim_2f0fF {size} C={capacitance:.10g}"
            elif kind == "pnp":
                card = f"Q{name} {nets} {device.model}"
            else:
                raise g.DesignError(f"no foundry reference card for {device.model}")
            rows.append(card)
    return "\n".join([*rows, f".ends {top}", ""])
